import { TombMark } from "../icons";

const GITHUB = "https://github.com/Manthan-1610/revenant";

const LINKS: ReadonlyArray<[label: string, href: string]> = [
  ["Ritual", "#ritual"],
  ["Pulse", "#pulse"],
  ["Try it", "#try-it"],
  ["Proof", "#proof"],
  ["Kiro", "#kiro"],
];

// Sticky 60 px nav (Req 3.3): wordmark with the tombstone mark, anchor links to each section and
// the GitHub link. Below 768 px only the wordmark and the GitHub link show.
export default function Nav() {
  return (
    <nav
      aria-label="Primary"
      className="sticky top-0 z-20 border-b border-line bg-[rgba(7,6,12,0.72)] backdrop-blur-md"
    >
      <div className="mx-auto flex h-[60px] max-w-[1120px] items-center gap-6 px-5">
        <a
          href="#top"
          className="flex items-center gap-2.5 font-display text-[18px] leading-none font-black tracking-[0.28em] no-underline"
        >
          <TombMark className="h-[22px] w-[22px] shrink-0" />
          REVENANT
        </a>
        <div className="ml-auto flex gap-[22px] text-sm text-muted">
          {LINKS.map(([label, href]) => (
            <a key={href} href={href} className="no-underline hover:text-text max-md:hidden">
              {label}
            </a>
          ))}
          <a href={GITHUB} className="no-underline hover:text-text">
            GitHub ↗
          </a>
        </div>
      </div>
    </nav>
  );
}
