import type { BeatView, PropertyView } from "./types";

const fmt = (n: number): string => String(Math.round(n * 100) / 100);

/**
 * SVG path data for the heart monitor (Req 3.5, 5.1): one segment per Beat, in Beat order,
 * each `width / beats.length` wide. Status 200 draws an upward spike and null a flat line,
 * both in `green`; any other integer status draws a downward spike in `amber`. Each segment
 * starts with its own `M`, so a Beat is drawn in exactly one colour.
 */
export function ecgPath(
  beats: BeatView[],
  width: number,
  height: number,
): { green: string; amber: string } {
  const green: string[] = [];
  const amber: string[] = [];
  if (beats.length === 0) return { green: "", amber: "" };
  const step = width / beats.length;
  const mid = height / 2;
  const amp = height * 0.4;
  beats.forEach((beat, i) => {
    const x0 = i * step;
    const x1 = x0 + step;
    if (beat.status_code === null) {
      green.push(`M${fmt(x0)} ${fmt(mid)}L${fmt(x1)} ${fmt(mid)}`);
      return;
    }
    const peak = beat.status_code === 200 ? mid - amp : mid + amp;
    const segment =
      `M${fmt(x0)} ${fmt(mid)}` +
      `L${fmt(x0 + step * 0.35)} ${fmt(mid)}` +
      `L${fmt(x0 + step * 0.5)} ${fmt(peak)}` +
      `L${fmt(x0 + step * 0.65)} ${fmt(mid)}` +
      `L${fmt(x1)} ${fmt(mid)}`;
    (beat.status_code === 200 ? green : amber).push(segment);
  });
  return { green: green.join(""), amber: amber.join("") };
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
