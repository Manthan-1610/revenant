// Status badge shared by the heart monitor and gaps sections. The text is the status value
// itself (Req 3.6). Green is reserved for `pass`, amber for `gap` (Req 5.1); any other status
// gets a neutral badge so neither accent is used outside its role.
const TONE: Record<string, string> = {
  pass: "border-ecg text-ecg",
  gap: "border-amber text-amber",
};

export default function Badge({ status }: { status: string }) {
  const tone = TONE[status] ?? "border-text/40 text-text";
  return (
    <span
      className={`inline-block shrink-0 rounded border px-1.5 py-0.5 font-mono text-xs uppercase tracking-wide ${tone}`}
    >
      {status}
    </span>
  );
}
